"""
Dynamic Seat Auction System - Python Backend
A real-time seat upgrade auction platform for United Airlines passengers.
"""

from flask import Flask, jsonify, request, render_template
from flask_cors import CORS
from datetime import datetime, timedelta
import threading
import time

app = Flask(__name__)
CORS(app)

# Auction configuration
AUCTION_DURATION_MINUTES = 20
PRICE_DECREASE_PER_MINUTE = 2
MAX_RECENT_ACTIVITIES = 20

# Initialize auction start time and activities flag
AUCTION_START_TIME = None
ACTIVITIES_INITIALIZED = False

# Initial seat data with base prices
INITIAL_SEATS = [
    {
        'id': 1,
        'class': 'Premium Economy',
        'seatNumber': '12C',
        'features': ['Extra legroom', 'Priority boarding', 'Enhanced meal service'],
        'basePrice': 150,  # Starting buy now price
        'currentBid': 75,
        'type': 'premium',
        'available': 3,
        'sold': False
    },
    {
        'id': 2,
        'class': 'Premium Economy',
        'seatNumber': '14A',
        'features': ['Extra legroom', 'Priority boarding', 'Enhanced meal service'],
        'basePrice': 150,
        'currentBid': 80,
        'type': 'premium',
        'available': 3,
        'sold': False
    },
    {
        'id': 3,
        'class': 'Business Class',
        'seatNumber': '8A',
        'features': ['Lie-flat seat', 'Premium dining', 'Lounge access', 'Priority check-in'],
        'basePrice': 500,
        'currentBid': 250,
        'type': 'business',
        'available': 2,
        'sold': False
    },
    {
        'id': 4,
        'class': 'Business Class',
        'seatNumber': '6D',
        'features': ['Lie-flat seat', 'Premium dining', 'Lounge access', 'Priority check-in'],
        'basePrice': 500,
        'currentBid': 240,
        'type': 'business',
        'available': 2,
        'sold': False
    },
    {
        'id': 5,
        'class': 'First Class',
        'seatNumber': '2B',
        'features': ['Private suite', 'Gourmet dining', 'Dedicated flight attendant', 'Premium amenities'],
        'basePrice': 1500,
        'currentBid': 800,
        'type': 'first',
        'available': 1,
        'sold': False
    },
    {
        'id': 6,
        'class': 'First Class',
        'seatNumber': '1A',
        'features': ['Private suite', 'Gourmet dining', 'Dedicated flight attendant', 'Premium amenities'],
        'basePrice': 1500,
        'currentBid': 850,
        'type': 'first',
        'available': 1,
        'sold': False
    }
]

# In-memory data storage
seats = INITIAL_SEATS.copy()
# Store passenger bids: {passenger_id: {'seat_id': int, 'amount': int}}
passenger_bids = {}
auction_active = True
# Store recent activity with timestamps
recent_activities = []
# Track if user has made a purchase (to disable all actions)
user_purchases = {}  # {passenger_id: seat_id}


def get_minutes_elapsed():
    """Calculate minutes elapsed since auction start"""
    global AUCTION_START_TIME
    if AUCTION_START_TIME is None:
        AUCTION_START_TIME = datetime.now()
    elapsed = datetime.now() - AUCTION_START_TIME
    return elapsed.total_seconds() / 60


def calculate_current_buy_now_price(base_price):
    """
    Calculate current buy now price based on time elapsed.
    Price decreases by $2 every minute for 20 minutes.
    """
    minutes_elapsed = int(get_minutes_elapsed())
    if minutes_elapsed >= AUCTION_DURATION_MINUTES:
        minutes_elapsed = AUCTION_DURATION_MINUTES
    
    price_reduction = minutes_elapsed * PRICE_DECREASE_PER_MINUTE
    current_price = base_price - price_reduction
    
    # Ensure price doesn't go negative
    return max(current_price, 0)


def get_time_remaining():
    """Get remaining time in seconds"""
    elapsed_seconds = (datetime.now() - AUCTION_START_TIME).total_seconds()
    remaining_seconds = (AUCTION_DURATION_MINUTES * 60) - elapsed_seconds
    return max(int(remaining_seconds), 0)


def add_activity(message, minutes_ago=0):
    """Add an activity to the recent activities log"""
    global recent_activities
    timestamp = datetime.now() - timedelta(minutes=minutes_ago)
    activity = {
        'message': message,
        'timestamp': timestamp.isoformat()
    }
    recent_activities.insert(0, activity)  # Add to beginning
    # Keep only the last MAX_RECENT_ACTIVITIES activities
    if len(recent_activities) > MAX_RECENT_ACTIVITIES:
        recent_activities = recent_activities[:MAX_RECENT_ACTIVITIES]


def initialize_mock_activities():
    """Initialize mock activities with realistic timestamps"""
    global recent_activities
    recent_activities = []
    
    # Add activities in chronological order (oldest to newest)
    # Since add_activity inserts at the beginning, newest will appear first
    mock_activities = [
        ("Business Class - Seat 6D price update", 8),
        ("New bid placed on First Class - Seat 2B", 7),
        ("Premium Economy - Seat 12C upgrade interest", 2),
        ("New bid placed on Business Class - Seat 8A", 1),
    ]
    
    for message, minutes_ago in mock_activities:
        add_activity(message, minutes_ago=minutes_ago)


@app.route('/')
def index():
    """Serve the main HTML page"""
    global ACTIVITIES_INITIALIZED
    # Initialize mock activities only once
    if not ACTIVITIES_INITIALIZED:
        initialize_mock_activities()
        ACTIVITIES_INITIALIZED = True
    return render_template('index.html')


@app.route('/api/seats', methods=['GET'])
def get_seats():
    """
    Get all available seats with current prices.
    Prices decrease by $2 every minute.
    """
    available_seats = []
    for seat in seats:
        seat_copy = seat.copy()
        if not seat['sold']:
            seat_copy['buyNowPrice'] = calculate_current_buy_now_price(seat['basePrice'])
            available_seats.append(seat_copy)
    
    return jsonify({
        'seats': available_seats,
        'timeRemaining': get_time_remaining(),
        'auctionActive': auction_active
    })


@app.route('/api/bid', methods=['POST'])
def place_bid():
    """
    Place a bid on a seat.
    Rules:
    - A passenger can only bid for ONE seat at a time
    - Bid must be higher than current bid + minimum increment ($10)
    """
    data = request.json
    passenger_id = data.get('passengerId')
    seat_id = data.get('seatId')
    bid_amount = data.get('bidAmount')
    
    if not all([passenger_id, seat_id, bid_amount]):
        return jsonify({'error': 'Missing required fields'}), 400
    
    # Check if auction is still active
    if not auction_active or get_time_remaining() <= 0:
        return jsonify({'error': 'Auction has ended'}), 400
    
    # Find the seat
    seat = next((s for s in seats if s['id'] == seat_id and not s['sold']), None)
    if not seat:
        return jsonify({'error': 'Seat not available'}), 404
    
    # Check if passenger already has a bid on a DIFFERENT seat
    if passenger_id in passenger_bids:
        existing_bid = passenger_bids[passenger_id]
        if existing_bid['seat_id'] != seat_id:
            return jsonify({
                'error': 'You can only bid on one seat at a time. Please cancel your existing bid first.',
                'existingSeatId': existing_bid['seat_id']
            }), 400
    
    # Validate bid amount (must be at least $10 more than current bid)
    min_bid = seat['currentBid'] + 10
    if bid_amount < min_bid:
        return jsonify({'error': f'Bid must be at least ${min_bid}'}), 400
    
    # Validate bid cannot exceed Buy Now price
    current_buy_now_price = calculate_current_buy_now_price(seat['basePrice'])
    if bid_amount > current_buy_now_price:
        return jsonify({'error': f'Bid cannot exceed Buy Now price of ${current_buy_now_price}'}), 400
    
    # Update seat's current bid
    seat['currentBid'] = bid_amount
    
    # Store passenger's bid
    passenger_bids[passenger_id] = {
        'seat_id': seat_id,
        'amount': bid_amount,
        'timestamp': datetime.now().isoformat()
    }
    
    # Log activity
    add_activity(f"New bid placed on {seat['class']} - Seat {seat['seatNumber']}")
    
    return jsonify({
        'success': True,
        'message': f'Bid placed successfully for ${bid_amount}',
        'seat': {
            'id': seat['id'],
            'class': seat['class'],
            'seatNumber': seat['seatNumber'],
            'currentBid': seat['currentBid']
        }
    })


@app.route('/api/buy', methods=['POST'])
def buy_seat():
    """
    Buy a seat at the current buy now price.
    This removes the passenger's bid if they had one.
    """
    global user_purchases
    
    data = request.json
    passenger_id = data.get('passengerId')
    seat_id = data.get('seatId')
    
    if not all([passenger_id, seat_id]):
        return jsonify({'error': 'Missing required fields'}), 400
    
    # Check if auction is still active
    if not auction_active or get_time_remaining() <= 0:
        return jsonify({'error': 'Auction has ended'}), 400
    
    # Find the seat
    seat = next((s for s in seats if s['id'] == seat_id and not s['sold']), None)
    if not seat:
        return jsonify({'error': 'Seat not available'}), 404
    
    # Calculate current buy now price
    current_price = calculate_current_buy_now_price(seat['basePrice'])
    
    # Mark seat as sold and store the purchase price
    seat['sold'] = True
    seat['purchasePrice'] = current_price
    
    # Track that this user made a purchase
    user_purchases[passenger_id] = seat_id
    
    # Log activity
    add_activity(f"{seat['class']} - Seat {seat['seatNumber']} sold via Buy Now")
    
    # Remove all bids for this seat (since it's now sold)
    passengers_to_remove = [pid for pid, bid in passenger_bids.items() if bid['seat_id'] == seat_id]
    for pid in passengers_to_remove:
        del passenger_bids[pid]
    
    return jsonify({
        'success': True,
        'message': f'Seat purchased successfully!',
        'seat': {
            'id': seat['id'],
            'class': seat['class'],
            'seatNumber': seat['seatNumber'],
            'price': current_price
        }
    })


@app.route('/api/passenger/<passenger_id>/bids', methods=['GET'])
def get_passenger_bids(passenger_id):
    """Get the current bid for a passenger"""
    has_purchased = passenger_id in user_purchases
    
    if passenger_id not in passenger_bids:
        return jsonify({
            'bid': None,
            'hasPurchased': has_purchased
        })
    
    bid = passenger_bids[passenger_id]
    seat = next((s for s in seats if s['id'] == bid['seat_id']), None)
    
    if not seat:
        return jsonify({
            'bid': None,
            'hasPurchased': has_purchased
        })
    
    # Determine if passenger is still leading
    is_leading = bid['amount'] >= seat['currentBid']
    
    return jsonify({
        'bid': {
            'seatId': bid['seat_id'],
            'seat': {
                'class': seat['class'],
                'seatNumber': seat['seatNumber']
            },
            'amount': bid['amount'],
            'currentBid': seat['currentBid'],
            'status': 'leading' if is_leading else 'outbid',
            'timestamp': bid['timestamp']
        },
        'hasPurchased': has_purchased
    })


@app.route('/api/auction/status', methods=['GET'])
def get_auction_status():
    """Get current auction status"""
    minutes_elapsed = int(get_minutes_elapsed())
    
    return jsonify({
        'active': auction_active and get_time_remaining() > 0,
        'timeRemaining': get_time_remaining(),
        'minutesElapsed': minutes_elapsed,
        'totalDuration': AUCTION_DURATION_MINUTES * 60,
        'priceDecreasePerMinute': PRICE_DECREASE_PER_MINUTE,
        'totalBids': len(passenger_bids),
        'availableSeats': len([s for s in seats if not s['sold']])
    })


@app.route('/api/auction/results', methods=['GET'])
def get_auction_results():
    """
    Get auction results after auction ends.
    Shows winning bids and sold seats.
    """
    results = {
        'ended': not auction_active or get_time_remaining() <= 0,
        'soldSeats': [],
        'unsoldSeats': []
    }
    
    for seat in seats:
        # For sold seats, use purchase price if available, otherwise current bid
        if seat['sold']:
            final_price = seat.get('purchasePrice', seat['currentBid'])
        else:
            final_price = calculate_current_buy_now_price(seat['basePrice'])
        
        seat_info = {
            'id': seat['id'],
            'class': seat['class'],
            'seatNumber': seat['seatNumber'],
            'finalPrice': final_price,
            'sold': seat['sold']
        }
        
        if seat['sold']:
            results['soldSeats'].append(seat_info)
        else:
            results['unsoldSeats'].append(seat_info)
    
    # Find winning bidders
    winning_bids = []
    for passenger_id, bid in passenger_bids.items():
        seat = next((s for s in seats if s['id'] == bid['seat_id']), None)
        if seat and not seat['sold']:
            # Check if this passenger's bid equals the highest bid (they are the winner)
            if bid['amount'] == seat['currentBid']:
                winning_bids.append({
                    'seatId': bid['seat_id'],
                    'seat': {
                        'class': seat['class'],
                        'seatNumber': seat['seatNumber']
                    },
                    'winningBid': bid['amount'],
                    'timestamp': bid['timestamp']
                })
    
    results['winningBids'] = winning_bids
    
    return jsonify(results)


@app.route('/api/activities', methods=['GET'])
def get_activities():
    """Get recent activities with timestamps"""
    return jsonify({
        'activities': recent_activities
    })


@app.route('/api/reset', methods=['POST'])
def reset_auction():
    """Reset the auction (for testing purposes)"""
    global seats, passenger_bids, auction_active, AUCTION_START_TIME, recent_activities, user_purchases, ACTIVITIES_INITIALIZED
    
    seats = [seat.copy() for seat in INITIAL_SEATS]
    passenger_bids = {}
    user_purchases = {}
    auction_active = True
    AUCTION_START_TIME = datetime.now()
    
    # Re-initialize mock activities
    initialize_mock_activities()
    ACTIVITIES_INITIALIZED = True
    
    return jsonify({'success': True, 'message': 'Auction reset successfully'})


if __name__ == '__main__':
    # Note: Set debug=False for production deployment
    # For development, you can set debug=True via environment variable
    import os
    debug_mode = os.environ.get('FLASK_DEBUG', 'False').lower() == 'true'
    app.run(debug=debug_mode, host='0.0.0.0', port=5000)
