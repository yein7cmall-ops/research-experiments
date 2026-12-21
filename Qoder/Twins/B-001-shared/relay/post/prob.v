`timescale 1ns/1ps
`default_nettype none
// K01. Fixed sensorimotor convention: two opposite signed drives, first spike wins.
module compete(input wire signed [7:0] p0,p1,input wire need1,tie,output wire motor);
 function [5:0] drive;
  input reg signed [7:0] v;input reg d;
  begin if(v==0)drive=20;else if(v[7]^d)drive=30;else drive=10;end
 endfunction
 wire [7:0] t0,t1;
 hh_latency l(.drive(drive(p0,need1)),.latency(t0));
 hh_latency r(.drive(drive(p1,need1)),.latency(t1));
 assign motor=(t0==t1) ? tie : (t1<t0);
endmodule

// External apparatus, no map/answer path to either agent. A choice is registered first.
module source_world(input wire clk,clear,load,input wire [15:0] setting,
 input wire [3:0] item,input wire decision,output wire feedback,empty);
 reg [15:0] actual;
 always @(posedge clk)begin
  if(clear)actual<=0;else if(load)actual<=setting;
 end
 assign feedback=decision^actual[item];assign empty=actual==0;
endmodule

// A has 16 pairs of local signed synapses. It never receives test queries or B state.
module source_agent(input wire clk,clear,init,train,input wire [15:0] seed,
 input wire [3:0] x,y,input wire second,high,decision,outcome,
 output wire choice,check_choice,output wire [15:0] rng,
 output wire signed [7:0] p0,p1,v0,v1,output wire [5:0] message,output wire empty);
 reg signed [3:0] a[0:15],b[0:15];reg [15:0] r;integer k;
 wire [3:0] n0=a[x][3] ? -a[x] : a[x];wire [3:0] n1=b[x][3] ? -b[x] : b[x];
 assign rng=r;assign choice=(n0==n1) ? r[6] : n1<n0;
 assign p0={{4{a[x][3]}},a[x]};assign p1={{4{b[x][3]}},b[x]};
 wire signed [7:0] other={{4{a[y][3]}},a[y]};
 // Composing two learned binary effects: equal effects preserve the action.
 assign v0=second ? -(p0*other) : p0;
 assign v1=second ? -(p1*other) : p1;
 compete verify(v0,v1,x[0],r[6],check_choice);
 always @(posedge clk)begin
  if(clear||init)begin
   r<=clear ? 16'd0 : seed;
   for(k=0;k<16;k=k+1)begin a[k]<=0;b[k]<=0;end
  end else if(train)begin
   if(decision)b[x]<=outcome ? b[x]+1'b1 : b[x]-1'b1;
   else a[x]<=outcome ? a[x]+1'b1 : a[x]-1'b1;
   r<={r[14:0],r[15]^r[13]^r[12]^r[10]};
  end
 end
 wire [15:0] nz;wire [3:0] peers;genvar g;
 generate for(g=0;g<16;g=g+1)begin:check
  assign nz[g]=(a[g]!=0)||(b[g]!=0);
 end
 for(g=0;g<4;g=g+1)begin:match
  assign peers[g]=(a[x][3]==a[12+g][3])&&(b[x][3]==b[12+g][3])&&(a[x]!=0)&&(b[x]!=0);
 end endgenerate
 assign empty=(nz==0)&&(r==0);
 reg [5:0] token;
 always @*begin
  case(peers)
   4'b0011:token={x,1'b0,high};
   4'b0101:token={x,high,1'b0};
   4'b1001:token={x,high,high};
   4'b0110:token={x,high,!high};
   4'b1010:token={x,high,1'b1};
   4'b1100:token={x,1'b1,high};
   default:token=6'h3f;
  endcase
 end
 assign message=token;
endmodule

// One B. No ports for the hidden rule, A's evidence, training feedback, permutation,
// condition, other B answers or model predictions. All clones use this exact circuit.
module listener(input wire clk,init,grow,listen,erase_scratch,ask,
 input wire [15:0] seed,input wire [3:0] birth_row,inspect_row,
 input wire [5:0] symbol,input wire [8:0] query,input wire [3:0] query_index,
 output wire [15:0] inspect,rng,output wire [4:0] slots,
 output wire [7:0] signed_score,output wire motor,scratch_clear);
 reg [15:0] w[0:11];reg [15:0] r;reg [4:0] consumed;
 reg signed [7:0] score;
 wire [15:0] next_r={r[14:0],r[15]^r[13]^r[12]^r[10]};
 wire [15:0] first=w[query[3:0]],second=w[query[7:4]];
 function signed [7:0] mul;
  input reg signed [3:0] a,b;
  begin mul=a*b;end
 endfunction
 wire signed [7:0] dot=mul(first[3:0],second[3:0])+mul(first[7:4],second[7:4])+mul(first[11:8],second[11:8])+mul(first[15:12],second[15:12]);
 integer c;
 always @(posedge clk)begin
  if(init)begin r<=seed;consumed<=0;score<=0;end
  else if(grow)begin
   for(c=0;c<4;c=c+1)w[birth_row][4*c+:4]<=r[c] ? 4'h1 : 4'hf;
   r<=next_r;
  end else if(listen)begin
   // Centered coactivation: +3 for the co-occurring feature, -1 otherwise.
   if(symbol[5:2]<12)for(c=0;c<4;c=c+1)
    w[symbol[5:2]][4*c+:4]<=w[symbol[5:2]][4*c+:4]+((symbol[1:0]==c) ? 4'd3 : 4'hf);
   r<=next_r;consumed<=consumed+1'b1;
  end else if(erase_scratch)score<=0;
  else if(ask)score<=dot;
 end
 assign rng=r;assign slots=consumed;assign scratch_clear=score==0;
 assign inspect=(inspect_row<12) ? w[inspect_row] : 0;
 assign signed_score=score;
 compete choose(-score,score,query[8],r[query_index],motor);
endmodule
`default_nettype wire
